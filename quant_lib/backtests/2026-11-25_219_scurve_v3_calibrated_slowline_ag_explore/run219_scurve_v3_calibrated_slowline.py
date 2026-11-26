#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 219 (Explore · Route C Step 4 · V3b Calibrated Gates + Slow-Line / 3-MA Compression):
  Diagnoses `quant_lib/entries/s_curve/v3_unified.py` (`V3b_RoleAndBar`, `5_10_20 / 10_20_35 / 20_35_60`)
  on domestic `15` main contracts x `10` timeframes (`3m` + `5m..2d`), `Design_2025_2026 ONLY`
  (`Val_Look=0, MT4_Look=0`), `U_Gate2 >= 8t`, `StepBE_No48` & `Wait3R_No48`, dual costs (`D-57` & `2t`),
  with slow-line/3-MA 5-quantile X-ray + boolean splits (`triad_aligned`, `s_line_or_a2l`, `macro_pos`),
  `S-0744/S-0746` sample inspection, 11 pre-registered calibrated & slow-line policies (`C0..C10`),
  and 20-seed `RS` controls on `C4/C7/C8/C9/C10`.

  Strictly read-only on `v3_unified.py`, `Run 196 V2`, `live_monitor/`, `Val_Pre2025`, and `MT4`.
"""
from __future__ import annotations

import hashlib
import json
import multiprocessing as mp
import os
import subprocess
import sys
import time
import warnings
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_ID = 219
RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parents[2]

R171_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_171_ma102035_duckhead_r4_ag_explore"
R172_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore"
R189_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-23_189_scurve_3branch_ablation_ag_explore"

for _p in (PROJECT_ROOT, PROJECT_ROOT / "research-ui", PROJECT_ROOT / "live_monitor", R171_DIR, R172_DIR, R189_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
from e08_backtest.core_v1.report import build_core_manifest, verify_report_numbers_in_json  # noqa: E402
from live_monitor.incubator.runner import _strict_close_ts  # noqa: E402
import run171_ma102035_duckhead_r4_explore as r171  # noqa: E402
import run172_duckhead_f3_f4_pnl_diag_explore as r172  # noqa: E402
import run189_scurve_3branch_ablation_explore as r189  # noqa: E402

from quant_lib.entries.s_curve import v2_dual_track_engine as eng2, v3_unified as eng3  # noqa: E402
from quant_lib.regimes.ma_primitives import (  # noqa: E402
    ensure_period,
    is_arc_to_line_recent,
    precompute_ma_primitives_context,
    scan_ma_line,
)

r189.TF_PRIORITY_SHARED["3m"] = 9

DATA_CUTOFF = r189.DATA_CUTOFF
CUTOFF_TS = r189.CUTOFF_TS
DESIGN_START = r189.DESIGN_START
DESIGN_START_TS = r189.DESIGN_START_TS
SPLIT_2026_TS = r189.SPLIT_2026_TS

ALL_9TFS: Tuple[str, ...] = tuple(r189.ALL_TFS)
ALL_10TFS: Tuple[str, ...] = ("3m",) + ALL_9TFS
FOCUS_5_120: Tuple[str, ...] = tuple(r189.FOCUS_TFS)
FOCUS_3_120: Tuple[str, ...] = ("3m",) + FOCUS_5_120
MACRO_TFS: Tuple[str, ...] = ("240m", "1d", "2d")

SCOPES: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("All_10TF", ALL_10TFS),
    ("All_9TF", ALL_9TFS),
    ("Focus_5m_120m", FOCUS_5_120),
    ("Focus_3m_120m", FOCUS_3_120),
    ("Macro_240m_2d", MACRO_TFS),
    ("TF_3m", ("3m",)),
)

UNIVERSE_15: Tuple[str, ...] = tuple(r189.UNIVERSE_15)
U_GATE2_TICKS = float(r189.U_GATE2_TICKS)
N_RS_SEEDS = int(r189.N_RS_SEEDS)
PRIMARY_EXITS: Tuple[str, str] = ("StepBE_No48", "Wait3R_No48")
EVENT_MATCH_TOL_BARS = 2

XRAY_FEATURES_4: Tuple[str, ...] = (
    "ut_s_j",
    "gap_ms_atr",
    "gap_ms_over_fm",
    "ut_m_j",
)

POLICIES: Tuple[str, ...] = (
    "C0_Base",
    "C1_CalibLaunch_Keep",
    "C2_ShallowRetrace",
    "C3_Shallow_KeepBar",
    "C4_DualRoute_Local",
    "C5_SlowAligned",
    "C6_SlowCarrier",
    "C7_SlowAligned_KeepBar",
    "C8_SlowAligned_CalibPure",
    "C9_SlowAligned_Shallow",
    "C10_SlowAligned_WithMacro",
)

DISPLAY_MODELS: Tuple[str, ...] = ("V2_All_Union",) + POLICIES
RS_POLICIES: Tuple[str, ...] = (
    "C4_DualRoute_Local",
    "C7_SlowAligned_KeepBar",
    "C8_SlowAligned_CalibPure",
    "C9_SlowAligned_Shallow",
    "C10_SlowAligned_WithMacro",
)
BY_TF_MODELS: Tuple[str, ...] = (
    "V2_All_Union",
    "C0_Base",
    "C4_DualRoute_Local",
    "C7_SlowAligned_KeepBar",
    "C8_SlowAligned_CalibPure",
    "C9_SlowAligned_Shallow",
    "C10_SlowAligned_WithMacro",
)


def _sha12(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12]


def run_p0_checks() -> Dict[str, Any]:
    v3_sha = _sha12(Path(eng3.__file__))
    v2_sha = _sha12(Path(eng2.__file__))
    assert v3_sha == "eaa55dc5a5ad", f"Unexpected V3 sha12={v3_sha}"
    assert v2_sha == "ab137549843c", f"Unexpected V2 sha12={v2_sha}"

    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "e08_backtest/core_v1/tests", "-p", "test_*.py"],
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
    assert proc.returncode == 0 and ran > 0, f"core_v1 tests failed:\n{proc.stderr}\n{proc.stdout}"
    return {
        "p0_all_pass": True,
        "v3_unified_sha12": v3_sha,
        "v2_sha12": v2_sha,
        "core_v1_tests_ran": int(ran),
    }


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


def _extract_features(ctx_mp: Dict[str, Any], ev: Dict[str, Any]) -> Dict[str, Any]:
    f = int(ev["f"])
    m = int(ev["m"])
    s = int(ev["s"])
    j = int(ev["j"])
    sd = int(ev["side"])
    i_max = int(ev["t_pk"])
    i_min = int(ev["i_min"])
    sgn = float(sd)

    kin_f = ensure_period(ctx_mp, f)
    kin_m = ensure_period(ctx_mp, m)
    kin_s = ensure_period(ctx_mp, s)
    line_m = scan_ma_line(ctx_mp, m)
    line_s = scan_ma_line(ctx_mp, s)

    run_bars_m = int(line_m["up_bars"][j] if sd == 1 else line_m["dn_bars"][j])
    carrier_run_p = float(run_bars_m) / float(m)
    is_a2l_m = bool(is_arc_to_line_recent(ctx_mp, m, j, sd))

    u_f = sgn * kin_f["v"]
    u_max = float(u_f[i_max])
    u_min = float(u_f[i_min])
    u_j = float(u_f[j])
    sp_f = float(kin_f["sqrt_p"])
    u_max_sp = u_max * sp_f
    u_rec_sp = (u_j - u_min) * sp_f
    rho_v = (u_min / u_max) if abs(u_max) > 1e-12 else 0.0

    u_tilde_m = sgn * kin_m["v_tilde"]
    ut_m_j = float(u_tilde_m[j]) if np.isfinite(u_tilde_m[j]) else 0.0
    ut_m_pk = float(np.nanmax(u_tilde_m[i_max : j + 1]))
    m_keep_ratio = (ut_m_j / ut_m_pk) if (np.isfinite(ut_m_pk) and ut_m_pk > 1e-12) else 0.0

    gap_fm = sgn * (kin_f["ma_rel"] - kin_m["ma_rel"])
    seg_gap = gap_fm[i_max : j + 1]
    max_gap = float(np.nanmax(seg_gap))
    min_gap = float(np.nanmin(seg_gap))
    gap_retrace = ((max_gap - min_gap) / max_gap) if (np.isfinite(max_gap) and max_gap > 1e-12) else 0.0

    atr_j = float(ctx_mp["atr"][j])
    bar_body_atr = (sgn * float(ctx_mp["c_rel"][j] - ctx_mp["o_rel"][j]) / atr_j) if (np.isfinite(atr_j) and atr_j > 1e-12) else 0.0

    # Slow-line / 3-MA structure features
    vs_j = float(kin_s["v_tilde"][j])
    ut_s_j = (sgn * vs_j) if np.isfinite(vs_j) else 0.0

    ma_f_j = float(kin_f["ma_rel"][j])
    ma_m_j = float(kin_m["ma_rel"][j])
    ma_s_j = float(kin_s["ma_rel"][j])
    if np.isfinite(ma_m_j) and np.isfinite(ma_s_j):
        gap_ms_j = sgn * (ma_m_j - ma_s_j)
    else:
        gap_ms_j = 0.0

    gap_ms_atr = (gap_ms_j / atr_j) if (np.isfinite(atr_j) and atr_j > 1e-12 and np.isfinite(gap_ms_j)) else 0.0
    gap_ms_over_fm = (gap_ms_j / max_gap) if (np.isfinite(max_gap) and max_gap > 1e-12 and np.isfinite(gap_ms_j)) else 0.0
    gap_fm_j = (sgn * (ma_f_j - ma_m_j)) if (np.isfinite(ma_f_j) and np.isfinite(ma_m_j)) else 0.0
    triad_aligned = bool(gap_fm_j > 0.0 and gap_ms_j > 0.0)

    is_line_s = bool(line_s["line_up"][j] if sd == 1 else line_s["line_dn"][j])
    is_overfast_s = bool(line_s["overfast_up"][j] if sd == 1 else line_s["overfast_dn"][j])
    is_a2l_s = bool(is_arc_to_line_recent(ctx_mp, s, j, sd))
    s_line_or_a2l = bool(is_line_s or is_a2l_s)

    return {
        "carrier_run_p": float(carrier_run_p),
        "is_a2l_m": bool(is_a2l_m),
        "u_max_sp": float(u_max_sp),
        "rho_v": float(rho_v),
        "u_rec_sp": float(u_rec_sp),
        "m_keep_ratio": float(m_keep_ratio),
        "ut_m_j": float(ut_m_j),
        "gap_retrace": float(gap_retrace),
        "bar_body_atr": float(bar_body_atr),
        "ut_s_j": float(ut_s_j),
        "gap_ms_j": float(gap_ms_j),
        "gap_ms_atr": float(gap_ms_atr),
        "gap_ms_over_fm": float(gap_ms_over_fm),
        "triad_aligned": bool(triad_aligned),
        "is_line_s": bool(is_line_s),
        "is_overfast_s": bool(is_overfast_s),
        "is_a2l_s": bool(is_a2l_s),
        "s_line_or_a2l": bool(s_line_or_a2l),
    }


def _passes_policy(feats: Dict[str, Any], tf: str, macro_pos: str, policy: str) -> bool:
    if policy == "C0_Base":
        return True

    keep = (feats["m_keep_ratio"] >= 0.55) and (feats["ut_m_j"] >= 0.35)
    bar_ok = feats["bar_body_atr"] >= 0.30
    fresh_arc_imp = bool(feats["is_a2l_m"]) and (feats["ut_m_j"] >= 0.70) and (feats["bar_body_atr"] >= 0.60)
    shallow = (feats["gap_retrace"] <= 0.62) and (feats["rho_v"] >= -0.30)
    slow_align = bool(feats["triad_aligned"]) and (feats["ut_s_j"] >= 0.15)

    if policy == "C1_CalibLaunch_Keep":
        return ((feats["u_max_sp"] >= 1.25) or fresh_arc_imp) and keep
    if policy == "C2_ShallowRetrace":
        return shallow
    if policy == "C3_Shallow_KeepBar":
        return shallow and keep and bar_ok
    if policy == "C4_DualRoute_Local":
        return (shallow and keep and bar_ok and feats["u_max_sp"] >= 1.25) or fresh_arc_imp
    if policy == "C5_SlowAligned":
        return slow_align
    if policy == "C6_SlowCarrier":
        return bool(feats["triad_aligned"]) and bool(feats["s_line_or_a2l"]) and (not bool(feats["is_overfast_s"]))
    if policy == "C7_SlowAligned_KeepBar":
        return slow_align and keep and bar_ok
    if policy == "C8_SlowAligned_CalibPure":
        return slow_align and keep and bar_ok and ((feats["u_max_sp"] >= 1.25) or fresh_arc_imp)
    if policy == "C9_SlowAligned_Shallow":
        return slow_align and keep and bar_ok and shallow
    if policy == "C10_SlowAligned_WithMacro":
        return slow_align and keep and bar_ok and (macro_pos == "WithMacroTrend")

    raise ValueError(f"Unknown policy={policy!r}")


def inspect_samples() -> List[Dict[str, Any]]:
    cases = [
        ("STR-V2-0012/S-0744", "KQ.i@CZCE.OI", "tianqin:KQ.i@CZCE.OI", "3m", 1795467780, -1),
        ("STR-V2-0012/S-0746", "KQ.i@CFFEX.IM", "tianqin:KQ.i@CFFEX.IM", "3m", 1795606020, -1),
    ]
    out: List[Dict[str, Any]] = []
    for sid, sym, cid, tf, jt, side in cases:
        bars = list(data_adapter.bars(PROJECT_ROOT, sym, tf, limit=0, contract_id=cid)["bars"])
        times = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        j0 = int(np.where(times == jt)[0][0])
        off = max(0, j0 - 400)
        sub = bars[off : j0 + 10]
        j0s = j0 - off
        o, h, l, c = r171.bars_to_arrays(sub)
        ctx_mp = precompute_ma_primitives_context(o, h, l, c, periods=(5, 10, 20, 35, 60))
        ch = r172.r147.r123.prepare_chart_arrays(sub)
        evs = eng3.scan_v3_unified(ctx_mp, "10_20_35", variant="V3b_RoleAndBar", side=side)
        near = [ev for ev in evs if abs(int(ev["j"]) - j0s) <= 2]
        ev = near[0]
        feats = _extract_features(ctx_mp, ev)
        mpos = _classify_macro_pos(ch, int(ev["j"]), side)
        pol_pass = {p: _passes_policy(feats, tf, mpos, p) for p in POLICIES}
        out.append({
            "sample_id": sid,
            "sym": sym,
            "tf": tf,
            "j_hit": int(ev["j"]) + off,
            "dj": int(ev["j"]) - j0s,
            "macro_pos": mpos,
            "features": {k: (round(v, 4) if isinstance(v, float) else v) for k, v in feats.items()},
            "policy_pass": pol_pass,
        })
    return out


def _dedup_union_trades(*lists: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    seen: set[Tuple[str, str, int, int]] = set()
    out: List[Dict[str, Any]] = []
    for lst in lists:
        for r in lst:
            key = (str(r["sym"]), str(r["tf"]), int(r["j"]), int(r["side"]))
            if key not in seen:
                seen.add(key)
                out.append(r)
    return out


def _make_trade_record(
    sym: str,
    tf: str,
    j: int,
    sd: int,
    risk: float,
    times_open: np.ndarray,
    times_c: np.ndarray,
    ch: Dict[str, Any],
    ex: Dict[str, Dict[str, Any]],
    feats: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    rec: Dict[str, Any] = {
        "sym": sym,
        "tf": tf,
        "j": int(j),
        "side": int(sd),
        "risk": float(risk),
        "entry_close_ts": int(times_c[j]),
        "year_bucket": "H2_2026" if int(times_open[j]) >= SPLIT_2026_TS else "H1_2025",
        "macro_pos": _classify_macro_pos(ch, j, sd),
        "exits": {
            ek: {
                "exit_close_ts": int(ex[ek]["exit_close_ts"]),
                "breakeven_close_ts": ex[ek]["breakeven_close_ts"],
                "gross_r": float(ex[ek]["gross_r"]),
                "net_d57_r": float(ex[ek]["net_d57_r"]),
                "net_2t_r": float(ex[ek]["net_2t_r"]),
            }
            for ek in PRIMARY_EXITS
        },
    }
    if feats is not None:
        rec["feats"] = feats
    return rec


def _process_sym_tf_worker(args: Tuple[str, str, Dict[str, Dict[str, float]]]) -> Dict[str, Any]:
    sym, tf, cost_table = args
    cost_info = cost_table[sym.split("@", 1)[1]]
    tick = float(cost_info["tick"])

    empty_out = {
        "sym": sym,
        "tf": tf,
        "design_bars": 0,
        "v2_records": [],
        "v3_records": [],
        "rs_agg": {},
    }
    bars = r171.load_bars_strict(sym, tf, CUTOFF_TS)
    if len(bars) < 70:
        return empty_out

    times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
    times_c = np.array([int(_strict_close_ts(b, tf)) for b in bars], dtype=np.int64)
    d0 = next((i for i, t in enumerate(times_open) if t >= DESIGN_START_TS), None)
    if d0 is None:
        return empty_out

    n = len(bars)
    design_bars = int(n - d0)
    o, h, l, c = r171.bars_to_arrays(bars)
    ch = r172.r147.r123.prepare_chart_arrays(bars)
    dummy_false = np.zeros(n, dtype=bool)
    sim_cache: Dict[Tuple[int, int, int, int], Dict[str, Dict[str, Any]]] = {}

    # 1. Frozen Run 196 V2_All_Union
    min_j_v2 = max(0, int(d0) - 90)
    ctx_v2 = eng2.precompute_engine_context(o, h, l, c, times_open, shift_p0=True)
    v2_10: List[Dict[str, Any]] = []
    v2_5: List[Dict[str, Any]] = []
    for sk, target_lst in (("10_20_35", v2_10), ("5_10_20", v2_5)):
        sc = eng2.scan_series_dual_track(ctx_v2, scale_key=sk, min_j=min_j_v2)
        for tk in ("track1_b4", "track2_b5"):
            for ev in sc[tk]:
                j_v = int(ev["j"])
                sd_v = int(ev["side"])
                tpk_v = int(ev["t_pk"])
                if not (d0 <= j_v < n - 1) or tpk_v < 0 or tpk_v > j_v:
                    continue
                sl_v, rk_v = r172.compute_unified_stop(h, l, c, tpk_v, j_v, sd_v, tick)
                if float(rk_v / tick) < U_GATE2_TICKS:
                    continue
                ex_v = r189._sim_five_exits_cached(sim_cache, o, h, l, c, ch, times_c, dummy_false, cost_info, j_v, sd_v, sl_v, rk_v)
                rec = _make_trade_record(sym, tf, j_v, sd_v, rk_v, times_open, times_c, ch, ex_v)
                rec["near_v2"] = True
                target_lst.append(rec)
    v2_union = _dedup_union_trades(v2_10, v2_5)
    v2_points = {(int(r["j"]), int(r["side"])) for r in v2_union}

    # 2. V3b_RoleAndBar across 3 triads (priority order 10_20_35, 5_10_20, 20_35_60)
    min_j_v3 = max(0, int(d0) - 90)
    ctx_mp = precompute_ma_primitives_context(o, h, l, c, periods=(5, 10, 20, 35, 60))
    by_scale: Dict[str, List[Dict[str, Any]]] = {}
    for sk in ("10_20_35", "5_10_20", "20_35_60"):
        evs = eng3.scan_v3_unified(ctx_mp, sk, variant="V3b_RoleAndBar", min_j=min_j_v3)
        lst: List[Dict[str, Any]] = []
        for ev in evs:
            j_v = int(ev["j"])
            sd_v = int(ev["side"])
            tpk_v = int(ev["t_pk"])
            if not (d0 <= j_v < n - 1) or tpk_v < 0 or tpk_v > j_v:
                continue
            sl_v, rk_v = r172.compute_unified_stop(h, l, c, tpk_v, j_v, sd_v, tick)
            if float(rk_v / tick) < U_GATE2_TICKS:
                continue
            ex_v = r189._sim_five_exits_cached(sim_cache, o, h, l, c, ch, times_c, dummy_false, cost_info, j_v, sd_v, sl_v, rk_v)
            feats = _extract_features(ctx_mp, ev)
            rec = _make_trade_record(sym, tf, j_v, sd_v, rk_v, times_open, times_c, ch, ex_v, feats=feats)
            rec["near_v2"] = any((j_v + dj, sd_v) in v2_points for dj in range(-EVENT_MATCH_TOL_BARS, EVENT_MATCH_TOL_BARS + 1))
            lst.append(rec)
        by_scale[sk] = lst

    v3_union = _dedup_union_trades(by_scale["10_20_35"], by_scale["5_10_20"], by_scale["20_35_60"])

    # 3. 20-seed RS controls for RS_POLICIES
    rs_agg: Dict[str, Dict[str, List[Tuple[int, float, float]]]] = {}
    valid_lo = max(int(d0), 70) if n > 140 else max(int(d0), 40)
    valid_hi = n - 2
    if valid_hi > valid_lo:
        for pol in RS_POLICIES:
            sub_p = [r for r in v3_union if _passes_policy(r["feats"], tf, r["macro_pos"], pol)]
            if not sub_p:
                continue
            risk_pool = [r["risk"] for r in sub_p]
            side_pool = [r["side"] for r in sub_p]
            n_u = len(sub_p)
            rs_agg[pol] = {ek: [] for ek in PRIMARY_EXITS}
            for seed_i in range(N_RS_SEEDS):
                h_seed = int(hashlib.md5(f"r219|{sym}|{tf}|{pol}|{seed_i}".encode()).hexdigest()[:8], 16)
                rng = np.random.default_rng(h_seed)
                js = sorted(int(x) for x in rng.integers(valid_lo, valid_hi, size=n_u))
                by_exit: Dict[str, List[Tuple[str, int, int, int | None, float, float]]] = {ek: [] for ek in PRIMARY_EXITS}
                for k_i, jr in enumerate(js):
                    sr = side_pool[k_i]
                    rk = risk_pool[k_i]
                    sl_r = float(c[jr] - sr * rk)
                    ex_r = r189._sim_five_exits_cached(sim_cache, o, h, l, c, ch, times_c, dummy_false, cost_info, jr, sr, sl_r, rk)
                    tc_e = int(times_c[jr])
                    for ek in PRIMARY_EXITS:
                        ed = ex_r[ek]
                        by_exit[ek].append((sym, tc_e, int(ed["exit_close_ts"]), ed["breakeven_close_ts"], float(ed["net_2t_r"]), float(ed["net_d57_r"])))
                for ek in PRIMARY_EXITS:
                    kept_rs = r172._k1_filter_rs_seed_single_tf(by_exit[ek])
                    rs_agg[pol][ek].append((len(kept_rs), sum(x[4] for x in kept_rs), sum(x[5] for x in kept_rs)))

    return {
        "sym": sym,
        "tf": tf,
        "design_bars": design_bars,
        "v2_records": v2_union,
        "v3_records": v3_union,
        "rs_agg": rs_agg,
    }


def _avg_rank(arr: np.ndarray) -> np.ndarray:
    n = len(arr)
    order = np.argsort(arr, kind="mergesort")
    sorted_vals = arr[order]
    ranks = np.empty(n, dtype=np.float64)
    i = 0
    while i < n:
        j = i + 1
        while j < n and sorted_vals[j] == sorted_vals[i]:
            j += 1
        avg_r = 0.5 * (i + j - 1) + 1.0
        ranks[order[i:j]] = avg_r
        i = j
    return ranks


def _spearman_rho(xs: Sequence[float], ys: Sequence[float]) -> float:
    if len(xs) < 3:
        return 0.0
    ax = np.asarray(xs, dtype=np.float64)
    ay = np.asarray(ys, dtype=np.float64)
    mask = np.isfinite(ax) & np.isfinite(ay)
    ax, ay = ax[mask], ay[mask]
    if len(ax) < 3 or float(np.std(ax)) < 1e-12 or float(np.std(ay)) < 1e-12:
        return 0.0
    rx = _avg_rank(ax)
    ry = _avg_rank(ay)
    rx -= rx.mean()
    ry -= ry.mean()
    denom = float(np.sqrt(np.sum(rx * rx) * np.sum(ry * ry)))
    return round(float(np.sum(rx * ry) / denom), 4) if denom > 1e-12 else 0.0


def _compute_quintile_xray(kept: Sequence[Dict[str, Any]], ek: str) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    if not kept:
        return out
    ys = np.array([float(r["exits"][ek]["net_2t_r"]) for r in kept], dtype=np.float64)
    for feat in XRAY_FEATURES_4:
        xs = np.array([float(r["feats"][feat]) for r in kept], dtype=np.float64)
        rho = _spearman_rho(xs, ys)
        order = np.argsort(xs, kind="mergesort")
        splits = np.array_split(order, 5)
        qs: List[Dict[str, Any]] = []
        for qi, idx_arr in enumerate(splits, start=1):
            sub_y = ys[idx_arr]
            sub_x = xs[idx_arr]
            n_q = int(len(idx_arr))
            s2 = float(np.sum(sub_y))
            qs.append({
                "q": qi,
                "n": n_q,
                "lo": round(float(np.min(sub_x)), 3),
                "hi": round(float(np.max(sub_x)), 3),
                "wr_pct": round(100.0 * float(np.sum(sub_y > 0.0)) / max(n_q, 1), 1),
                "sum_2t_r": round(s2, 2),
                "avg_2t_r": round(s2 / max(n_q, 1), 4),
            })
        out[feat] = {
            "rho": rho,
            "q5_minus_q1": round(qs[-1]["avg_2t_r"] - qs[0]["avg_2t_r"], 4),
            "quintiles": qs,
        }
    return out


def _compute_split_breakdown(kept: Sequence[Dict[str, Any]], ek: str, total_bars: int) -> Dict[str, Any]:
    splits: List[Tuple[str, Sequence[Tuple[str, Any]]]] = [
        ("triad_aligned", [("True", True), ("False", False)]),
        ("s_line_or_a2l", [("True", True), ("False", False)]),
        ("macro_pos", [("WithMacroTrend", "WithMacroTrend"), ("SwingTransition", "SwingTransition"), ("CounterMacro", "CounterMacro")]),
    ]
    out: Dict[str, Any] = {}
    for key_name, buckets in splits:
        out[key_name] = {}
        for b_lbl, b_val in buckets:
            if key_name == "macro_pos":
                sub = [r for r in kept if r["macro_pos"] == b_val]
            else:
                sub = [r for r in kept if bool(r["feats"][key_name]) == bool(b_val)]
            m = r189._compute_metrics(sub, ek, total_bars)
            ov_n = sum(1 for r in sub if r.get("near_v2", False))
            non_v2 = [float(r["exits"][ek]["net_2t_r"]) for r in sub if not r.get("near_v2", False)]
            m["overlap_v2_n"] = ov_n
            m["non_v2_n"] = len(non_v2)
            m["non_v2_sum_2t_r"] = round(sum(non_v2), 2)
            out[key_name][b_lbl] = m
    return out


def _enrich_metrics(
    kept: Sequence[Dict[str, Any]],
    ek: str,
    total_bars: int,
    rs_cell_map: Dict[Tuple[str, str], Dict[str, Dict[str, List[Tuple[int, float, float]]]]],
    model: str,
    tfs: Sequence[str],
    attach_rs: bool = True,
) -> Dict[str, Any]:
    base = r189._compute_metrics(kept, ek, total_bars)
    stat = r189._attach_rs(base, kept, rs_cell_map, model, tfs, ek) if attach_rs else {
        **base, "rs_avg_2t": None, "rs_sd_2t": None, "delta_2t": None, "z_2t": None, "beat_rs_seeds": None, "win_seeds_str": "—",
    }
    vals_2t = [float(r["exits"][ek]["net_2t_r"]) for r in kept]
    best1 = max(vals_2t) if vals_2t else 0.0
    stat["drop_best1_2t_r"] = round(float(stat["sum_2t_r"]) - max(0.0, best1), 2)
    ov_n = sum(1 for r in kept if r.get("near_v2", False))
    non_v2 = [float(r["exits"][ek]["net_2t_r"]) for r in kept if not r.get("near_v2", False)]
    stat["overlap_v2_n"] = ov_n
    stat["overlap_v2_pct"] = round(100.0 * ov_n / max(len(kept), 1), 1)
    stat["non_v2_n"] = len(non_v2)
    stat["non_v2_sum_2t_r"] = round(sum(non_v2), 2)
    return stat


def _render_model_table(lines: List[str], models: Sequence[str], scope_res: Dict[str, Any], ek: str) -> None:
    lines.extend([
        "| 模型 / 提纯 | `Ind N` (`WR%`) | `D57 净R` (`Eq15%`) | `2t 净R` (`均R` / `DD` / `Eq15%` / `PF`) | `H1 / H2 2t R` | `去最赢1` | `Δ vs RS` (`z` / `seed`) | `V2重合` (`Non-V2 N / 2t R`) | `ShK1 N / 2t R / DD / Eq15%` |",
        "|---|---:|---|---|---|---|---|---|---|",
    ])
    for m in models:
        ind = scope_res[m][ek]["ind"]
        sh = scope_res[m][ek]["shk1"]
        d_rs = "—" if ind["delta_2t"] is None else f"{ind['delta_2t']:+.4f} (`z={ind['z_2t']:+.2f}`, {ind['win_seeds_str']})"
        lines.append(
            f"| `{m}` | {ind['n']} ({ind['wr_2t_pct']}%) | "
            f"{ind['sum_d57_r']:+.2f}R ({ind['eq15_d57_pct']:+.2f}%) | "
            f"{ind['sum_2t_r']:+.2f}R ({ind['avg_2t_r']:+.4f} / {ind['max_dd_2t_r']:.2f}R / {ind['eq15_2t_pct']:+.2f}% / {ind['pf_2t']:.2f}) | "
            f"{ind['h1_sum_2t']:+.2f} / {ind['h2_sum_2t']:+.2f} | "
            f"{ind['drop_best1_2t_r']:+.2f}R | {d_rs} | "
            f"{ind['overlap_v2_n']} ({ind['overlap_v2_pct']}%, {ind['non_v2_n']} / {ind['non_v2_sum_2t_r']:+.2f}R) | "
            f"{sh['n']} / {sh['sum_2t_r']:+.2f}R / {sh['max_dd_2t_r']:.2f}R / {sh['eq15_2t_pct']:+.2f}% |"
        )


def _render_report(res: Dict[str, Any]) -> str:
    p0 = res["p0_checks"]
    v = res["verdict"]
    lines = [
        f"# Run {RUN_ID}：路线 C 第 4 步 · 阈值校正与慢线/三均线结构压频（含 `3m`）",
        "",
        f"- **口径**：国内 `15` 主连 × `10` 周期（`3m` + `5m..2d`）在 `Design_2025_2026 ONLY`（`{DESIGN_START}` .. `{DATA_CUTOFF}`，**`Val_Look=0, MT4_Look=0`**），`U_Gate2 >= {U_GATE2_TICKS:.0f}t`，统一脉冲极值止损，固定离场 `StepBE_No48` / `Wait3R_No48`。",
        f"- **P0 校验**：`v3_unified_sha12={p0['v3_unified_sha12']}`, `v2_sha12={p0['v2_sha12']}`, `core_v1={p0['core_v1_tests_ran']}/{p0['core_v1_tests_ran']}`, `C0_Base` 与 Run 217/218 复现 `0` 差 `True`。",
        f"- **核心裁定**：**`{v['status']}`** — {v['summary']}",
        "",
        "## 1. 样本体检（`S-0744` & `S-0746` 在 `V3b_10` 下的本地/慢线特征与 `C0..C10` 通过情况）",
        "",
        "| 样本 | `j` (`dj`) | `macro_pos` | `u_max_sp` | `rho_v` | `gap_ret` | `body_atr` | `ut_m_j` | `ut_s_j` | `gap_ms_atr` | `triad_aligned` | `s_line_or_a2l` | 被拦方案 |",
        "|---|---:|---|---:|---:|---:|---:|---:|---:|---|---|---|",
    ]
    for sr in res["samples"]:
        f = sr["features"]
        failed = [p for p in POLICIES if not sr["policy_pass"][p]]
        failed_str = "全过" if not failed else ", ".join(failed)
        sid_short = sr["sample_id"].split("/")[-1]
        lines.append(
            f"| `{sid_short}` | {sr['j_hit']} ({sr['dj']:+d}) | `{sr['macro_pos']}` | "
            f"{f['u_max_sp']:.3f} | {f['rho_v']:.3f} | {f['gap_retrace']:.3f} | {f['bar_body_atr']:.3f} | "
            f"{f['ut_m_j']:.3f} | {f['ut_s_j']:.3f} | {f['gap_ms_atr']:.3f} | "
            f"`{f['triad_aligned']}` | `{f['s_line_or_a2l']}` | `{failed_str}` |"
        )

    lines.extend(["", "## 2. 慢线/三均线结构 X 光（`V3b_All3_Union` · `IndepTF`）"])
    for sc_lbl in ("All_10TF", "Focus_5m_120m"):
        for ek in PRIMARY_EXITS:
            lines.extend([
                "",
                f"### 2.1 5 分位 X 光：`{sc_lbl}` · `{ek}`",
                "",
                "| 特征 | `Spearman rho` | `Q5 - Q1` | `Q1 (N / 净R / 均R)` | `Q2 (N / 净R / 均R)` | `Q3 (N / 净R / 均R)` | `Q4 (N / 净R / 均R)` | `Q5 (N / 净R / 均R)` |",
                "|---|---:|---:|---|---|---|---|---|",
            ])
            xr = res["xray_quintiles"][sc_lbl][ek]
            for feat in XRAY_FEATURES_4:
                fx = xr[feat]
                q_cells = [
                    f"{q['n']} / {q['sum_2t_r']:+.2f}R / {q['avg_2t_r']:+.4f}"
                    for q in fx["quintiles"]
                ]
                lines.append(f"| `{feat}` | {fx['rho']:+.4f} | {fx['q5_minus_q1']:+.4f} | " + " | ".join(q_cells) + " |")

    lines.extend(["", "### 2.2 布尔与宏观分组：`All_10TF` · `C0_Base` (`IndepTF`)"])
    for ek in PRIMARY_EXITS:
        lines.extend([
            "",
            f"#### 布尔分组：`All_10TF` · `{ek}`",
            "",
            "| 维度 | 分桶 | `N` (`WR%`) | `D57 净R` | `2t 净R` (`均R` / `DD` / `PF`) | `H1 / H2 2t R` | `V2重合` (`Non-V2 N / 2t R`) |",
            "|---|---|---:|---:|---|---|---|",
        ])
        sb = res["xray_splits"]["All_10TF"][ek]
        for dim_name in ("triad_aligned", "s_line_or_a2l", "macro_pos"):
            for b_lbl, m in sb[dim_name].items():
                lines.append(
                    f"| `{dim_name}` | `{b_lbl}` | {m['n']} ({m['wr_2t_pct']}%) | {m['sum_d57_r']:+.2f}R | "
                    f"{m['sum_2t_r']:+.2f}R ({m['avg_2t_r']:+.4f} / {m['max_dd_2t_r']:.2f}R / {m['pf_2t']:.2f}) | "
                    f"{m['h1_sum_2t']:+.2f} / {m['h2_sum_2t']:+.2f} | "
                    f"{m['overlap_v2_n']} ({m['non_v2_n']} / {m['non_v2_sum_2t_r']:+.2f}R) |"
                )

    lines.extend(["", "## 3. `C0..C10` 校正与慢线压频消融 vs 冻结 `V2_All_Union`"])
    for sc_lbl, _ in SCOPES:
        lines.extend(["", f"### 3.{sc_lbl}"])
        for ek in PRIMARY_EXITS:
            lines.extend(["", f"#### `{sc_lbl}` · `{ek}`", ""])
            _render_model_table(lines, DISPLAY_MODELS, res["summary"][sc_lbl], ek)

    lines.extend(["", "## 4. 逐周期明细（`3m` ~ `2d` · `IndepTF`）"])
    for m in BY_TF_MODELS:
        for ek in PRIMARY_EXITS:
            lines.extend([
                "",
                f"### 逐周期：`{m}` × `{ek}`",
                "",
                "| 周期 | `N` (`WR%`) | `D57 净R` | `2t 净R` (`均R` / `DD` / `PF`) | `H1 / H2 2t R` | `Δ vs RS` (`z` / `seed`) | `V2重合` (`Non-V2 2t R`) |",
                "|---|---:|---:|---|---|---|---|",
            ])
            for tf in ALL_10TFS:
                s = res["by_tf"][m][tf][ek]["ind"]
                d_rs = "—" if s["delta_2t"] is None else f"{s['delta_2t']:+.4f} (`z={s['z_2t']:+.2f}`, {s['win_seeds_str']})"
                lines.append(
                    f"| `{tf}` | {s['n']} ({s['wr_2t_pct']}%) | {s['sum_d57_r']:+.2f}R | "
                    f"{s['sum_2t_r']:+.2f}R ({s['avg_2t_r']:+.4f} / {s['max_dd_2t_r']:.2f}R / {s['pf_2t']:.2f}) | "
                    f"{s['h1_sum_2t']:+.2f} / {s['h2_sum_2t']:+.2f} | {d_rs} | "
                    f"{s['overlap_v2_n']} ({s['non_v2_sum_2t_r']:+.2f}R) |"
                )

    return "\n".join(lines) + "\n"


def main() -> None:
    t0 = time.time()
    p0 = run_p0_checks()
    samples_info = inspect_samples()
    cost_table = r172.r147.r123.load_full_cost_table()

    tasks = [(sym, tf, cost_table) for tf in ALL_10TFS for sym in UNIVERSE_15]

    v2_all_recs: List[Dict[str, Any]] = []
    v3_all_recs: List[Dict[str, Any]] = []
    rs_cell_map: Dict[Tuple[str, str], Dict[str, Dict[str, List[Tuple[int, float, float]]]]] = {}
    bars_by_tf: Dict[str, int] = defaultdict(int)

    with mp.get_context("fork").Pool(min(8, os.cpu_count() or 4)) as pool:
        for w in pool.imap_unordered(_process_sym_tf_worker, tasks, chunksize=1):
            sym = str(w["sym"])
            tf = str(w["tf"])
            bars_by_tf[tf] += int(w["design_bars"])
            v2_all_recs.extend(w["v2_records"])
            v3_all_recs.extend(w["v3_records"])
            if w["rs_agg"]:
                rs_cell_map[(sym, tf)] = w["rs_agg"]

    bars_by_scope = {sc_lbl: sum(bars_by_tf[tf] for tf in tfs) for sc_lbl, tfs in SCOPES}

    policy_recs: Dict[str, List[Dict[str, Any]]] = {"V2_All_Union": v2_all_recs}
    for pol in POLICIES:
        policy_recs[pol] = [r for r in v3_all_recs if _passes_policy(r["feats"], str(r["tf"]), str(r["macro_pos"]), pol)]

    summary: Dict[str, Any] = {}
    xray_quintiles: Dict[str, Any] = {}
    xray_splits: Dict[str, Any] = {}
    for sc_lbl, tfs in SCOPES:
        tf_set = set(tfs)
        tb = bars_by_scope[sc_lbl]
        summary[sc_lbl] = {}
        for m in DISPLAY_MODELS:
            sub = [r for r in policy_recs[m] if r["tf"] in tf_set]
            attach = m in RS_POLICIES
            summary[sc_lbl][m] = {}
            for ek in PRIMARY_EXITS:
                ind_kept = r189._filter_indep_tf_union(sub, ek, tfs)
                sh_kept = r189._k1_filter_shared_cross_tf(sub, ek)
                summary[sc_lbl][m][ek] = {
                    "ind": _enrich_metrics(ind_kept, ek, tb, rs_cell_map, m, tfs, attach_rs=attach),
                    "shk1": _enrich_metrics(sh_kept, ek, tb, rs_cell_map, m, tfs, attach_rs=False),
                }
                if m == "C0_Base" and sc_lbl in ("All_10TF", "Focus_5m_120m"):
                    xray_quintiles.setdefault(sc_lbl, {})[ek] = _compute_quintile_xray(ind_kept, ek)
                if m == "C0_Base" and sc_lbl == "All_10TF":
                    xray_splits.setdefault(sc_lbl, {})[ek] = _compute_split_breakdown(ind_kept, ek, tb)

    # P0 reproducibility assertion against Run 217/218 V3b_All3_Union
    c0_sb = summary["All_10TF"]["C0_Base"]["StepBE_No48"]["ind"]
    assert c0_sb["n"] == 14585 and abs(float(c0_sb["sum_2t_r"]) - 688.76) < 0.02, f"Run 217/218 C0 mismatch: {c0_sb}"

    by_tf_res: Dict[str, Any] = {}
    for m in BY_TF_MODELS:
        by_tf_res[m] = {}
        attach = m in RS_POLICIES
        for tf in ALL_10TFS:
            sub = [r for r in policy_recs[m] if r["tf"] == tf]
            by_tf_res[m][tf] = {}
            for ek in PRIMARY_EXITS:
                ind_kept = r189._filter_indep_tf_union(sub, ek, (tf,))
                by_tf_res[m][tf][ek] = {
                    "ind": _enrich_metrics(ind_kept, ek, bars_by_tf[tf], rs_cell_map, m, (tf,), attach_rs=attach),
                }

    v2_sb = summary["All_10TF"]["V2_All_Union"]["StepBE_No48"]["ind"]
    v2_sh = summary["All_10TF"]["V2_All_Union"]["StepBE_No48"]["shk1"]

    best_pol = max(
        RS_POLICIES,
        key=lambda k: summary["All_10TF"][k]["StepBE_No48"]["ind"]["eq15_2t_pct"],
    )
    b_ind = summary["All_10TF"][best_pol]["StepBE_No48"]["ind"]
    b_sh = summary["All_10TF"][best_pol]["StepBE_No48"]["shk1"]
    b_w3 = summary["All_10TF"][best_pol]["Wait3R_No48"]["ind"]
    v_status = (
        "V3_COMPRESSION_BREAKTHROUGH"
        if (b_ind["n"] <= 4800 and b_ind["avg_2t_r"] >= 0.15 and b_sh["sum_2t_r"] > v2_sh["sum_2t_r"])
        else "V3_COMPRESSION_DIAGNOSTIC"
    )

    parts = []
    for k in RS_POLICIES:
        s_i = summary["All_10TF"][k]["StepBE_No48"]["ind"]
        s_sh = summary["All_10TF"][k]["StepBE_No48"]["shk1"]
        w_i = summary["All_10TF"][k]["Wait3R_No48"]["ind"]
        parts.append(
            f"{k}: StepBE {s_i['n']}t/{s_i['sum_2t_r']:+.2f}R (均R {s_i['avg_2t_r']:+.4f}, Eq15 {s_i['eq15_2t_pct']:+.2f}%, z={s_i['z_2t']:+.2f}, ShK1={s_sh['sum_2t_r']:+.2f}R) | Wait3R {w_i['n']}t/{w_i['sum_2t_r']:+.2f}R (均R {w_i['avg_2t_r']:+.4f}, Eq15 {w_i['eq15_2t_pct']:+.2f}%, z={w_i['z_2t']:+.2f})"
        )

    verdict = {
        "status": v_status,
        "best_rs_policy": best_pol,
        "summary": (
            f"All_10TF V2_All StepBE={v2_sb['n']}t/{v2_sb['sum_2t_r']:+.2f}R (+{v2_sb['avg_2t_r']:.4f}, Eq15 {v2_sb['eq15_2t_pct']:+.2f}%, ShK1={v2_sh['sum_2t_r']:+.2f}R); "
            f"C0_Base={c0_sb['n']}t/{c0_sb['sum_2t_r']:+.2f}R; "
            f"Best({best_pol}) StepBE={b_ind['n']}t/{b_ind['sum_2t_r']:+.2f}R (Eq15 {b_ind['eq15_2t_pct']:+.2f}%, ShK1={b_sh['sum_2t_r']:+.2f}R), Wait3R={b_w3['sum_2t_r']:+.2f}R. "
            + " || ".join(parts)
        ),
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
        "report_constants": {
            "n_universe": 15,
            "n_tfs": 10,
            "n_9tfs": 9,
            "u_gate2_ticks": int(U_GATE2_TICKS),
            "n_rs_seeds": N_RS_SEEDS,
            "headers": [-12, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 20, 35, 48, 57, 196, 217, 218, 219],
            "policy_thresholds": [0.15, 0.30, 0.35, 0.55, 0.60, 0.62, 0.70, 1.25, -0.30],
        },
        "samples": samples_info,
        "bars_by_tf": dict(bars_by_tf),
        "bars_by_scope": bars_by_scope,
        "verdict": verdict,
        "xray_quintiles": xray_quintiles,
        "xray_splits": xray_splits,
        "summary": summary,
        "by_tf": by_tf_res,
    }

    report_md = _render_report(results)
    ok_num, missing = verify_report_numbers_in_json(report_md, results)
    results["report_num_verify"] = bool(ok_num)
    assert ok_num, f"Report number verification failed, missing={missing}"

    RUN_DIR.mkdir(parents=True, exist_ok=True)
    (RUN_DIR / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    (RUN_DIR / "report.md").write_text(report_md, encoding="utf-8")
    print(f"[Run {RUN_ID}] Done in {results['elapsed_sec']}s | report_num_verify={ok_num} | {v_status}")
    print(f"Summary: {verdict['summary']}")


if __name__ == "__main__":
    main()
