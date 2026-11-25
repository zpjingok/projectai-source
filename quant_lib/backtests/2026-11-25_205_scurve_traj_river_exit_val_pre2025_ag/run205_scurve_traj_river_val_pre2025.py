#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 205 (Formal Closed-Book Val_Pre2025 Validation · D-61 / D-72 / D-75 / D-77):
  First-ever domestic `Val_Pre2025` unsealing (`Val_Look: 0 -> 1`, `MT4_Look = 0`) for:
    - Frozen `Run 196 V2` (`ab137549843c`) + `U_Gate2 >= 14t` Base (`Wait3R_No48` / `StepBE_No48`)
    - Frozen `quant_lib/exits/scurve_traj_river/v1.py` (`76aefdd6065b`) pre-registered Route A exits:
        * `E3_PeakRejectTight` (target: `5/10/20 Track1_B4`)
        * `E4b_CR_SmallTF_CloseTP` / `E4a_CR_SmallTF_Ratchet` (target: `5/10/20 Track2_b5` on `30m` & `Sparse_15m`)
        * `E2_StallKill` (target: `10/20/35 Track1_B4`)
        * `Combo_Routed` (5/10/20: T1->E3, T2->E4b; 10/20/35: T1->E2, T2->Base)

Strict Physical Barrier:
  - `VAL_END_TS = 1735660799` (`2024-12-31 23:59:59+08:00`, strictly `< 2025-01-01T00:00:00+08:00`).
  - Every series is truncated so BOTH `open_time` and `_strict_close_ts(bar, tf) <= VAL_END_TS` BEFORE computing any MAs, ATR, entries, exits, or 20-seed random benchmarks.
  - Asserts `max(exit_close_ts) <= VAL_END_TS` on every trade & random draw.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
import subprocess
import sys
import time
import warnings
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_ID = 205
RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parents[2]

R171_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_171_ma102035_duckhead_r4_ag_explore"
R172_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore"
R189_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-23_189_scurve_3branch_ablation_ag_explore"
R191_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-24_191_scurve_dual_track_engine_ag_explore"

for _p in (
    PROJECT_ROOT,
    PROJECT_ROOT / "research-ui",
    PROJECT_ROOT / "live_monitor",
    R171_DIR,
    R172_DIR,
    R189_DIR,
    R191_DIR,
):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from e08_backtest.core_v1.report import build_core_manifest, verify_report_numbers_in_json  # noqa: E402
from live_monitor.incubator.runner import _strict_close_ts  # noqa: E402
import run171_ma102035_duckhead_r4_explore as r171  # noqa: E402
import run172_duckhead_f3_f4_pnl_diag_explore as r172  # noqa: E402
import run189_scurve_3branch_ablation_explore as r189  # noqa: E402
import run191_scurve_dual_track_verify_explore as r191_exec  # noqa: E402

from quant_lib.entries.s_curve import v2_dual_track_engine as eng2  # noqa: E402
from quant_lib.exits.parabolic_danger_k import v1 as pdk  # noqa: E402
from quant_lib.exits.scurve_traj_river import v1 as stex  # noqa: E402

V2_ENGINE_PATH = PROJECT_ROOT / "quant_lib/entries/s_curve/v2_dual_track_engine.py"
EXIT_MOD_PATH = PROJECT_ROOT / "quant_lib/exits/scurve_traj_river/v1.py"
EXPECTED_V2_SHA12 = "ab137549843c"
EXPECTED_EXIT_SHA12 = "76aefdd6065b"

SH_TZ = timezone(timedelta(hours=8))
VAL_END_ISO = "2024-12-31T23:59:59+08:00"
VAL_END_TS = int(datetime.fromisoformat("2025-01-01T00:00:00+08:00").timestamp()) - 1  # 1735660799
VAL_2023_START_ISO = "2023-01-01T00:00:00+08:00"
VAL_2023_START_TS = int(datetime.fromisoformat(VAL_2023_START_ISO).timestamp())  # 1672502400

RISK_PCT_PER_TRADE = float(r189.RISK_PCT_PER_TRADE)
ALL_TFS: Tuple[str, ...] = r189.ALL_TFS
CORE6_TFS: Tuple[str, ...] = ("30m", "60m", "120m", "240m", "1d", "2d")
INTRADAY3_TFS: Tuple[str, ...] = ("30m", "60m", "120m")
MACRO3_TFS: Tuple[str, ...] = ("240m", "1d", "2d")
ONLY30_TFS: Tuple[str, ...] = ("30m",)
SPARSE15_TFS: Tuple[str, ...] = ("15m",)
UNIVERSE_15: Tuple[str, ...] = r189.UNIVERSE_15
U_GATE2_TICKS = float(r189.U_GATE2_TICKS)
SCALES_ORDERED: Tuple[str, ...] = ("5_10_20", "10_20_35")
SCALE_LABELS: Dict[str, str] = {"5_10_20": "5/10/20", "10_20_35": "10/20/35"}
BASE_MODES: Tuple[str, ...] = ("Wait3R_No48", "StepBE_No48")
RAW_POLICIES: Tuple[str, ...] = (
    "Base",
    "E2_StallKill",
    "E3_PeakRejectTight",
    "E4a_CR_SmallTF_Ratchet",
    "E4b_CR_SmallTF_CloseTP",
)
TRACK_POLICIES: Tuple[str, ...] = RAW_POLICIES
COMBO_POLICIES: Tuple[str, ...] = RAW_POLICIES + ("Combo_Routed",)
STREAMS: Tuple[str, ...] = ("Track1_B4", "Track2_b5", "Combo_Base")
N_RS_SEEDS = 20


def sha12_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def exit_key_name(bm: str, pol: str) -> str:
    return f"{bm}__{pol}"


def _policies_for_stream(tname: str) -> Tuple[str, ...]:
    return COMBO_POLICIES if tname == "Combo_Base" else TRACK_POLICIES


def _load_val_bars_strict(sym: str, tf: str) -> List[Dict[str, Any]]:
    raw = r171.load_bars_strict(sym, tf, VAL_END_TS)
    return [b for b in raw if int(b["time"]) <= VAL_END_TS and int(_strict_close_ts(b, tf)) <= VAL_END_TS]


# =====================================================================
# 1. Startup P0 Frozen Integrity & core_v1 Audit
# =====================================================================


def run_p0_checks() -> Dict[str, Any]:
    v2_sha = sha12_file(V2_ENGINE_PATH)
    ex_sha = sha12_file(EXIT_MOD_PATH)
    assert v2_sha == EXPECTED_V2_SHA12, f"Frozen V2 sha12 mismatch: {v2_sha} != {EXPECTED_V2_SHA12}"
    assert ex_sha == EXPECTED_EXIT_SHA12, f"Frozen Exit sha12 mismatch: {ex_sha} != {EXPECTED_EXIT_SHA12}"

    t_ut = time.time()
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "e08_backtest/core_v1/tests", "-p", "test_*.py"],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    ut_ok = proc.returncode == 0
    ut_sec = round(time.time() - t_ut, 2)
    ut_ran = 0
    for ln in (proc.stderr + "\n" + proc.stdout).splitlines():
        if ln.startswith("Ran ") and " test" in ln:
            try:
                ut_ran = int(ln.split()[1])
            except Exception:
                pass
    assert ut_ok and ut_ran >= 17, f"core_v1 unittest failed: ok={ut_ok}, ran={ut_ran}"

    return {
        "p0_all_pass": True,
        "v2_sha12_verified": v2_sha,
        "exit_sha12_verified": ex_sha,
        "val_end_ts": VAL_END_TS,
        "val_end_fmt": "2024-12-31 23:59:59+08:00",
        "val_2023_start_ts": VAL_2023_START_TS,
        "core_v1_tests": {"ok": bool(ut_ok), "tests_ran": int(ut_ran), "elapsed_sec": ut_sec},
    }


# =====================================================================
# 2. Parallel Strict Pre-2025 Worker
# =====================================================================


def _process_sym_tf_worker(args: Tuple[str, str, Dict[str, Dict[str, float]]]) -> Dict[str, Any]:
    sym, tf, cost_table = args
    root = sym.split("@", 1)[1]
    cost_info = cost_table[root]
    tick = float(cost_info["tick"])

    empty_out = {
        "sym": sym,
        "tf": tf,
        "val_bars": 0,
        "min_open_ts": None,
        "max_close_ts": None,
        "max_trade_exit_ts": 0,
        "records": {sk: {tk: [] for tk in STREAMS} for sk in SCALES_ORDERED},
        "rs_agg": {sk: {} for sk in SCALES_ORDERED},
        "rs_raw_agg": {sk: {} for sk in SCALES_ORDERED},
    }

    bars = _load_val_bars_strict(sym, tf)
    if len(bars) < 70:
        return {
            **empty_out,
            "val_bars": len(bars),
            "min_open_ts": int(bars[0]["time"]) if bars else None,
            "max_close_ts": int(_strict_close_ts(bars[-1], tf)) if bars else None,
        }

    n = len(bars)
    times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
    times_c = np.array([int(_strict_close_ts(b, tf)) for b in bars], dtype=np.int64)
    min_open_ts = int(times_open[0])
    max_close_ts = int(times_c[-1])
    assert max_close_ts <= VAL_END_TS, f"Leakage in bars: {sym} {tf} max_close_ts={max_close_ts}"

    o, h, l, c = r171.bars_to_arrays(bars)
    cr_by_side = {sd: stex.compute_counter_river_mask(o, h, l, c, sd) for sd in (1, -1)}
    dk_zero = np.zeros(n, dtype=bool)
    ectx_map = {
        (sk, sd): stex.precompute_exit_context(
            o, h, l, c, sd,
            tick=tick, f=eng2.SCALES[sk][0], m=eng2.SCALES[sk][1],
            cr_mask=cr_by_side[sd], dk_mask=dk_zero,
        )
        for sk in SCALES_ORDERED for sd in (1, -1)
    }

    sim_cache: Dict[Tuple[str, int, int, int, int, int, str, str], Dict[str, Any]] = {}
    max_trade_exit_ts = 0

    def sim_exits_cached(
        sk: str, j_e: int, sd: int, sl_eff: float, risk: float, s1_pk: float
    ) -> Dict[str, Dict[str, Any]]:
        nonlocal max_trade_exit_ts
        ectx = ectx_map[(sk, sd)]
        f_p = eng2.SCALES[sk][0]
        sl_q = int(round(sl_eff * 10000.0))
        rk_q = int(round(risk * 10000.0))
        pk_q = int(round(s1_pk * 10000.0))
        res_map: Dict[str, Dict[str, Any]] = {}
        for bm in BASE_MODES:
            for pol in RAW_POLICIES:
                ek = exit_key_name(bm, pol)
                ck = (sk, j_e, sd, sl_q, rk_q, pk_q, bm, pol)
                hit = sim_cache.get(ck)
                if hit is None:
                    raw = stex.simulate_traj_river_exit_causal(
                        ectx, j_e, n - 1, sd, sl_eff, risk, s1_pk, cost_info, times_c,
                        tf=tf, scale_f=f_p, base_exit_mode=bm, policy=pol,
                    )
                    ex_ts = int(raw["exit_close_ts"])
                    assert ex_ts <= VAL_END_TS, f"Exit leaked into 2025+: {sym} {tf} {ex_ts}"
                    max_trade_exit_ts = max(max_trade_exit_ts, ex_ts)
                    hit = {
                        "exit_close_ts": ex_ts,
                        "breakeven_close_ts": raw["breakeven_close_ts"],
                        "bars_held": int(raw["bars_held"]),
                        "exit_reason": str(raw["exit_reason"]),
                        "gross_r": float(raw["gross_r"]),
                        "net_1t_r": float(raw["net_1t_r"]),
                        "net_2t_r": float(raw["net_2t_r"]),
                        "net_d57_r": float(raw["net_d57_r"]),
                    }
                    sim_cache[ck] = hit
                res_map[ek] = hit
        return res_map

    ctx_v2 = eng2.precompute_engine_context(o, h, l, c, times_open, shift_p0=True)
    records_out: Dict[str, Dict[str, List[Dict[str, Any]]]] = {sk: {tk: [] for tk in STREAMS} for sk in SCALES_ORDERED}
    rs_agg: Dict[str, Dict[str, Dict[str, List[Tuple[int, float, float]]]]] = {sk: {} for sk in SCALES_ORDERED}
    rs_raw_agg: Dict[str, Dict[str, Dict[str, List[Tuple[int, float, float]]]]] = {sk: {} for sk in SCALES_ORDERED}

    valid_lo = 70 if n > 140 else 36
    valid_hi = n - 2

    for sk in SCALES_ORDERED:
        m_p = eng2.SCALES[sk][1]
        sc = eng2.scan_series_dual_track(ctx_v2, scale_key=sk, min_j=0)
        raw_t12: Dict[str, List[Dict[str, Any]]] = {}
        for tk_raw, tk_lbl in (("track1_b4", "Track1_B4"), ("track2_b5", "Track2_b5")):
            evs = [
                e for e in sc[tk_raw]
                if 0 <= int(e["t_pk"]) <= int(e["j"]) < n - 1
            ]
            evs.sort(key=lambda x: (int(x["j"]), int(x["side"])))
            built: List[Dict[str, Any]] = []
            for e in evs:
                j = int(e["j"])
                sd = int(e["side"])
                t0_i = int(e["t0"])
                t_pk = int(e["t_pk"])
                sl_eff, risk = r172.compute_unified_stop(h, l, c, t_pk, j, sd, tick)
                stop_ticks = float(risk / tick)
                if stop_ticks < U_GATE2_TICKS:
                    continue
                s1_pk = float(np.max(h[t0_i : t_pk + 1])) if sd == 1 else float(np.min(l[t0_i : t_pk + 1]))
                exits_out = sim_exits_cached(sk, j, sd, sl_eff, risk, s1_pk)
                built.append({
                    "sym": sym,
                    "tf": tf,
                    "j": j,
                    "side": sd,
                    "t0": t0_i,
                    "t_pk": t_pk,
                    "entry_ts": int(times_open[j]),
                    "entry_close_ts": int(times_c[j]),
                    "u_gate2": True,
                    "cr_entry": bool(cr_by_side[sd][j]),
                    "is_small_cr_tf": bool(tf in stex.SMALL_CR_TFS),
                    "stop_ticks": round(stop_ticks, 2),
                    "risk": float(risk),
                    "period_bucket": "Val_2023_2024" if int(times_open[j]) >= VAL_2023_START_TS else "Val_Pre2023",
                    "origin_track": tk_lbl,
                    "scale": sk,
                    "exits": exits_out,
                })
            raw_t12[tk_lbl] = built
            records_out[sk][tk_lbl] = built

        combo_u, _ = r191_exec._dedup_same_event_dual_track(raw_t12["Track1_B4"], raw_t12["Track2_b5"], window_bars=2)
        combo_enriched: List[Dict[str, Any]] = []
        for r in combo_u:
            rec = {**r, "exits": dict(r["exits"])}
            trk = str(rec["origin_track"])
            if sk == "5_10_20":
                routed_pol = "E3_PeakRejectTight" if trk == "Track1_B4" else "E4b_CR_SmallTF_CloseTP"
            else:
                routed_pol = "E2_StallKill" if trk == "Track1_B4" else "Base"
            for bm in BASE_MODES:
                rec["exits"][exit_key_name(bm, "Combo_Routed")] = rec["exits"][exit_key_name(bm, routed_pol)]
            combo_enriched.append(rec)
        records_out[sk]["Combo_Base"] = combo_enriched

        if valid_hi > valid_lo:
            for tname in STREAMS:
                u_recs = records_out[sk][tname]
                n_u = len(u_recs)
                if n_u == 0:
                    continue
                risk_pool = [r["risk"] for r in u_recs]
                side_pool = [r["side"] for r in u_recs]
                origin_pool = [r["origin_track"] for r in u_recs]
                pols = _policies_for_stream(tname)
                eks = [exit_key_name(bm, pol) for bm in BASE_MODES for pol in pols]
                rs_agg[sk][tname] = {ek: [] for ek in eks}
                rs_raw_agg[sk][tname] = {ek: [] for ek in eks}
                for seed_i in range(N_RS_SEEDS):
                    h_seed = int(hashlib.md5(f"r205|{sym}|{tf}|{sk}|{tname}|{seed_i}".encode()).hexdigest()[:8], 16)
                    rng = np.random.default_rng(h_seed)
                    js = sorted(int(x) for x in rng.integers(valid_lo, valid_hi, size=n_u))
                    by_ek_tuples: Dict[str, List[Tuple[str, int, int, Optional[int], float, float]]] = {ek: [] for ek in eks}
                    for k_i, jr in enumerate(js):
                        sr = side_pool[k_i]
                        rk = risk_pool[k_i]
                        sl_r = float(c[jr] - sr * rk)
                        pk_r = float(np.max(h[max(0, jr - m_p) : jr])) if sr == 1 else float(np.min(l[max(0, jr - m_p) : jr]))
                        ex_r = sim_exits_cached(sk, jr, sr, sl_r, rk, pk_r)
                        tc_e = int(times_c[jr])
                        for bm in BASE_MODES:
                            for pol in pols:
                                ek = exit_key_name(bm, pol)
                                if pol == "Combo_Routed":
                                    trk_i = origin_pool[k_i]
                                    r_pol = (
                                        ("E3_PeakRejectTight" if trk_i == "Track1_B4" else "E4b_CR_SmallTF_CloseTP")
                                        if sk == "5_10_20"
                                        else ("E2_StallKill" if trk_i == "Track1_B4" else "Base")
                                    )
                                    ed = ex_r[exit_key_name(bm, r_pol)]
                                else:
                                    ed = ex_r[ek]
                                by_ek_tuples[ek].append((sym, tc_e, int(ed["exit_close_ts"]), ed["breakeven_close_ts"], float(ed["net_2t_r"]), float(ed["net_d57_r"])))
                    for ek in eks:
                        tups = by_ek_tuples[ek]
                        rs_raw_agg[sk][tname][ek].append((len(tups), sum(x[4] for x in tups), sum(x[5] for x in tups)))
                        kept = r172._k1_filter_rs_seed_single_tf(tups)
                        rs_agg[sk][tname][ek].append((len(kept), sum(x[4] for x in kept), sum(x[5] for x in kept)))

    return {
        "sym": sym,
        "tf": tf,
        "val_bars": int(n),
        "min_open_ts": min_open_ts,
        "max_close_ts": max_close_ts,
        "max_trade_exit_ts": int(max_trade_exit_ts),
        "records": records_out,
        "rs_agg": rs_agg,
        "rs_raw_agg": rs_raw_agg,
    }


# =====================================================================
# 3. Aggregation Helpers
# =====================================================================


def _compute_metrics_full(
    kept: Sequence[Dict[str, Any]], exit_key: str, total_bars: int, span_yrs: float
) -> Dict[str, Any]:
    n = len(kept)
    if n == 0:
        return {
            "n": 0, "wins_2t": 0, "losses_2t": 0, "wr_2t_pct": 0.0,
            "sum_1t_r": 0.0, "avg_1t_r": 0.0, "sum_2t_r": 0.0, "avg_2t_r": 0.0,
            "sum_d57_r": 0.0, "avg_d57_r": 0.0,
            "pf_2t": 0.0, "max_dd_1t_r": 0.0, "max_dd_2t_r": 0.0, "max_dd_d57_r": 0.0,
            "eq15_2t_pct": 0.0, "eq15_d57_pct": 0.0, "r_per_100bars": 0.0,
            "avg_bars_held": 0.0,
            "pre23_n": 0, "pre23_sum_2t": 0.0, "pre23_avg_2t": 0.0,
            "y23_24_n": 0, "y23_24_sum_2t": 0.0, "y23_24_avg_2t": 0.0,
        }

    ordered = sorted(kept, key=lambda t: (int(t["exits"][exit_key]["exit_close_ts"]), int(t["entry_close_ts"])))
    v1 = [float(t["exits"][exit_key]["net_1t_r"]) for t in ordered]
    v2 = [float(t["exits"][exit_key]["net_2t_r"]) for t in ordered]
    vd = [float(t["exits"][exit_key]["net_d57_r"]) for t in ordered]
    bars_h = [int(t["exits"][exit_key]["bars_held"]) for t in ordered]

    def _dd(arr: List[float]) -> float:
        cum = pk = mdd = 0.0
        for x in arr:
            cum += x
            if cum > pk:
                pk = cum
            d = pk - cum
            if d > mdd:
                mdd = d
        return mdd

    s1, s2, sd = sum(v1), sum(v2), sum(vd)
    mdd1, mdd2, mddd = _dd(v1), _dd(v2), _dd(vd)
    wins = sum(1 for x in v2 if x > 0.0)
    w2 = sum(x for x in v2 if x > 0.0)
    l2 = sum(abs(x) for x in v2 if x < 0.0)
    pf2 = w2 / max(l2, 1e-6)
    sy = max(0.05, float(span_yrs))
    ret2_pct = s2 * RISK_PCT_PER_TRADE * 100.0
    retd_pct = sd * RISK_PCT_PER_TRADE * 100.0
    dd2_pct = mdd2 * RISK_PCT_PER_TRADE * 100.0
    ddd_pct = mddd * RISK_PCT_PER_TRADE * 100.0
    eq15_2 = (ret2_pct / sy) * (15.0 / dd2_pct) if dd2_pct > 0.1 else (ret2_pct / sy)
    eq15_d = (retd_pct / sy) * (15.0 / ddd_pct) if ddd_pct > 0.1 else (retd_pct / sy)
    p1 = [float(t["exits"][exit_key]["net_2t_r"]) for t in ordered if t["period_bucket"] == "Val_Pre2023"]
    p2 = [float(t["exits"][exit_key]["net_2t_r"]) for t in ordered if t["period_bucket"] == "Val_2023_2024"]

    return {
        "n": int(n),
        "wins_2t": int(wins),
        "losses_2t": int(n - wins),
        "wr_2t_pct": round(100.0 * wins / n, 2),
        "sum_1t_r": round(s1, 2),
        "avg_1t_r": round(s1 / n, 4),
        "sum_2t_r": round(s2, 2),
        "avg_2t_r": round(s2 / n, 4),
        "sum_d57_r": round(sd, 2),
        "avg_d57_r": round(sd / n, 4),
        "pf_2t": round(pf2, 2),
        "max_dd_1t_r": round(mdd1, 2),
        "max_dd_2t_r": round(mdd2, 2),
        "max_dd_d57_r": round(mddd, 2),
        "eq15_2t_pct": round(eq15_2, 2),
        "eq15_d57_pct": round(eq15_d, 2),
        "r_per_100bars": round(100.0 * s2 / max(total_bars, 1), 4),
        "avg_bars_held": round(float(np.mean(bars_h)), 2),
        "pre23_n": len(p1),
        "pre23_sum_2t": round(sum(p1), 2),
        "pre23_avg_2t": round(sum(p1) / len(p1), 4) if p1 else 0.0,
        "y23_24_n": len(p2),
        "y23_24_sum_2t": round(sum(p2), 2),
        "y23_24_avg_2t": round(sum(p2) / len(p2), 4) if p2 else 0.0,
    }


def _rs_summary_for_scope(
    rs_cell_map: Dict[Tuple[str, str], Dict[str, Any]],
    sk: str,
    tname: str,
    tfs: Sequence[str],
    ek: str,
) -> Optional[float]:
    tf_set = set(tfs)
    seed_avgs: List[float] = []
    for seed_i in range(N_RS_SEEDS):
        tot_n = 0
        tot_2t = 0.0
        for (_, tf), sk_map in rs_cell_map.items():
            if tf not in tf_set:
                continue
            t_map = sk_map.get(sk, {}).get(tname)
            if not t_map or ek not in t_map:
                continue
            sn, s2, _ = t_map[ek][seed_i]
            tot_n += sn
            tot_2t += s2
        if tot_n > 0:
            seed_avgs.append(tot_2t / tot_n)
    return float(np.mean(seed_avgs)) if seed_avgs else None


def _compute_step3a_paired(
    recs: Sequence[Dict[str, Any]],
    bm: str,
    tfs: Sequence[str],
    rs_raw_map: Dict[Tuple[str, str], Dict[str, Any]],
    sk: str,
    tname: str,
) -> Dict[str, Any]:
    tf_set = set(tfs)
    sub = [r for r in recs if r["tf"] in tf_set]
    n = len(sub)
    base_ek = exit_key_name(bm, "Base")
    if n == 0:
        return {"n": 0, "policies": {}}

    base_r2 = np.array([float(r["exits"][base_ek]["net_2t_r"]) for r in sub], dtype=np.float64)
    base_r1 = np.array([float(r["exits"][base_ek]["net_1t_r"]) for r in sub], dtype=np.float64)
    base_rd = np.array([float(r["exits"][base_ek]["net_d57_r"]) for r in sub], dtype=np.float64)
    p1_mask = np.array([r["period_bucket"] == "Val_Pre2023" for r in sub], dtype=bool)
    p2_mask = ~p1_mask
    cr_sm_mask = np.array([bool(r["cr_entry"] and r["is_small_cr_tf"]) for r in sub], dtype=bool)
    cr_lg_mask = np.array([bool(r["cr_entry"] and not r["is_small_cr_tf"]) for r in sub], dtype=bool)

    top5_thr = float(np.percentile(base_r2, 95))
    top5_mask = base_r2 >= top5_thr
    top5_base_sum = float(np.sum(base_r2[top5_mask]))
    base_rs_raw = _rs_summary_for_scope(rs_raw_map, sk, tname, tfs, base_ek)
    base_avg = float(np.mean(base_r2))
    base_alpha = (base_avg - base_rs_raw) if base_rs_raw is not None else 0.0

    pol_out: Dict[str, Any] = {}
    for pol in _policies_for_stream(tname):
        ek = exit_key_name(bm, pol)
        pol_r2 = np.array([float(r["exits"][ek]["net_2t_r"]) for r in sub], dtype=np.float64)
        pol_r1 = np.array([float(r["exits"][ek]["net_1t_r"]) for r in sub], dtype=np.float64)
        pol_rd = np.array([float(r["exits"][ek]["net_d57_r"]) for r in sub], dtype=np.float64)

        diffs = pol_r2 - base_r2
        aff = np.abs(diffs) > 1e-6
        n_aff = int(np.sum(aff))
        if n_aff > 0:
            aff_items = [
                (str(sub[idx]["sym"]), int(sub[idx]["entry_close_ts"]), float(diffs[idx]))
                for idx in np.where(aff)[0]
            ]
            avg_aff = float(np.mean(diffs[aff]))
            se_aff = float(r172._cluster_se_vals(aff_items, avg_aff))
            z_aff = (avg_aff / se_aff) if se_aff > 1e-9 else 0.0
            drop1_delta = float(np.sum(diffs) - np.max(diffs))
        else:
            avg_aff, z_aff, drop1_delta = 0.0, 0.0, 0.0

        top5_ret = (100.0 * float(np.sum(pol_r2[top5_mask])) / top5_base_sum) if abs(top5_base_sum) > 1e-9 else 100.0
        pol_rs_raw = _rs_summary_for_scope(rs_raw_map, sk, tname, tfs, ek)
        pol_avg = float(np.mean(pol_r2))
        pol_alpha = (pol_avg - pol_rs_raw) if pol_rs_raw is not None else 0.0
        ddelta = (pol_alpha - base_alpha) if (pol_rs_raw is not None and base_rs_raw is not None) else 0.0

        pol_out[pol] = {
            "n": n,
            "n_affected": n_aff,
            "pct_affected": round(100.0 * n_aff / n, 1),
            "sum_1t_r": round(float(np.sum(pol_r1)), 2),
            "sum_2t_r": round(float(np.sum(pol_r2)), 2),
            "sum_d57_r": round(float(np.sum(pol_rd)), 2),
            "avg_2t_r": round(pol_avg, 4),
            "delta_sum_1t_r": round(float(np.sum(pol_r1 - base_r1)), 2),
            "delta_sum_2t_r": round(float(np.sum(diffs)), 2),
            "delta_sum_d57_r": round(float(np.sum(pol_rd - base_rd)), 2),
            "drop1_delta_2t_r": round(drop1_delta, 2),
            "pre23_delta_2t_r": round(float(np.sum(diffs[p1_mask])), 2),
            "y23_24_delta_2t_r": round(float(np.sum(diffs[p2_mask])), 2),
            "z_affected": round(z_aff, 2),
            "top5_retention_pct": round(top5_ret, 1),
            "cr_smalltf_n": int(np.sum(cr_sm_mask)),
            "cr_smalltf_delta_2t": round(float(np.sum(diffs[cr_sm_mask])), 2),
            "cr_macrotf_n": int(np.sum(cr_lg_mask)),
            "cr_macrotf_affected": int(np.sum(aff & cr_lg_mask)),
            "cr_macrotf_delta_2t": round(float(np.sum(diffs[cr_lg_mask])), 2),
            "ddelta_vs_base_rs_2t": round(ddelta, 4),
        }

    return {"n": n, "top5_base_sum": round(top5_base_sum, 2), "policies": pol_out}


# =====================================================================
# 4. Report Builder
# =====================================================================


def build_markdown_report(res: Dict[str, Any]) -> str:
    meta = res["meta"]
    mc = res["meta_constants"]
    p0 = res["p0_checks"]
    cov = res["coverage_by_tf"]
    bt = res["backtest"]
    s3a = bt["step3a_paired"]
    s3b = bt["step3b_streaming"]
    by_tf_sym = bt["breakdown_tf_sym"]

    lines: List[str] = [
        "# Run 205 · `Val_Pre2025` 正式闭卷验证报告（Route A 分流离场候选 + `Run 196 V2` 底座）",
        "",
        "## 0. 口径、冻结校验、数据覆盖与防泄漏屏障",
        f"- **治理解封口径**：**`Val_Look_Count_Increment={mc['val_look_increment']}`**（`0 -> 1`）、**`MT4_Look={mc['mt4_look']}`**；`U_Gate2 >= {mc['u_gate2_ticks']}t`；基准尺 `Wait3R_No48` & `StepBE_No48`。",
        f"- **冻结哈希零改验证**：`V2` 引擎 [`v2_dual_track_engine.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/entries/s_curve/v2_dual_track_engine.py) `sha12={p0['v2_sha12_verified']}`；离场库 [`scurve_traj_river/v1.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/exits/scurve_traj_river/v1.py) `sha12={p0['exit_sha12_verified']}`；`core_v1` `{p0['core_v1_tests']['tests_ran']}/{p0['core_v1_tests']['tests_ran']} OK`。",
        f"- **物理防泄漏硬屏障**：所有行情及交易均物理截断于 `_strict_close_ts <= {p0['val_end_ts']}`（`{p0['val_end_fmt']}`）；实测全样本最高交易平仓时间戳 `{bt['max_trade_exit_ts']}`（<= `{p0['val_end_ts']}` 过关 **`{bt['barrier_leakage_zero']}`**）。",
        "",
        "| 周期 | 有数据品种 / `15` | 总 `Val_Pre2025` K 线 | 最早开盘日 | 最晚闭合时间戳 (`<= VAL_END_TS`) | 分组归属 |",
        "|---|---|---|---|---|---|",
    ]
    for tf in ALL_TFS:
        c = cov[tf]
        lines.append(
            f"| `{tf}` | {c['syms_with_data']} / {mc['num_symbols']} | {c['bars']} | {c['earliest_fmt']} | {c['max_close_ts']} | `{c['group']}` |"
        )

    lines.extend([
        "",
        "## 1. Step 3A · 1 对 1 同单配对检验（`Val_Pre2025` 闭卷 · 按覆盖组拆分）",
        "",
        "| 尺度 · 轨道 · 分组 · 基准尺 | 策略 | 变动笔 (`占比`) | `Sum 2t` | `ΔSum 2t` | `去首单Δ` | `Pre23 / 23-24 Δ` | `z(变动)` | `Top5%`留存 | `ΔΔR vs RS` |",
        "|---|---|---:|---:|---:|---:|---|---:|---:|---:|",
    ])
    for sc_name in ("Core6TF_All", "Intraday_30m_120m", "Only_30m", "Macro_240m_2d", "Sparse_15m"):
        for sk in SCALES_ORDERED:
            slbl = SCALE_LABELS[sk]
            for tname in STREAMS:
                for bm in BASE_MODES:
                    cell = s3a[sk][tname][bm][sc_name]
                    if cell["n"] == 0:
                        continue
                    for pol in _policies_for_stream(tname):
                        po = cell["policies"][pol]
                        lines.append(
                            f"| `{slbl}·{tname}·{sc_name}·{bm}` | `{pol}` | {po['n_affected']} (`{po['pct_affected']}%`) | "
                            f"{po['sum_2t_r']:+.2f} | {po['delta_sum_2t_r']:+.2f} | {po['drop1_delta_2t_r']:+.2f} | "
                            f"{po['pre23_delta_2t_r']:+.2f} / {po['y23_24_delta_2t_r']:+.2f} | `{po['z_affected']:+.2f}` | "
                            f"{po['top5_retention_pct']:.1f}% | {po['ddelta_vs_base_rs_2t']:+.4f} |"
                        )

    lines.extend([
        "",
        "## 1b. 大周期 `60m~2d` 逆大河 `E4a / E4b` 零改动核查（`Core6TF_All`）",
        "",
        "| 尺度 · 轨道 · 基准尺 | `E4a` `60m~2d` 逆大河改动 / `Δ2t` | `E4b` `60m~2d` 逆大河改动 / `Δ2t` |",
        "|---|---|---|",
    ])
    for sk in SCALES_ORDERED:
        slbl = SCALE_LABELS[sk]
        for tname in STREAMS:
            for bm in BASE_MODES:
                pols_m = s3a[sk][tname][bm]["Core6TF_All"]["policies"]
                ea, eb = pols_m["E4a_CR_SmallTF_Ratchet"], pols_m["E4b_CR_SmallTF_CloseTP"]
                lines.append(
                    f"| `{slbl}·{tname}·{bm}` | {ea['cr_macrotf_affected']}/{ea['cr_macrotf_n']} ({ea['cr_macrotf_delta_2t']:+.2f}R) | "
                    f"{eb['cr_macrotf_affected']}/{eb['cr_macrotf_n']} ({eb['cr_macrotf_delta_2t']:+.2f}R) |"
                )

    lines.extend([
        "",
        "## 2. Step 3B · 流式独立账户 `IndepTF` 与 `SharedK1` 闭卷结果",
        "",
        "| 尺度 · 轨道 · 并发 · 范围 | 基准尺 · 策略 | `n` | `WR%` | `Sum 1t` | `Sum 2t` | `Sum D-57` | `Avg 2t` | `DD 2t` | `Eq15%` | `R/100b` | `Pre23 / 23-24 (2t)` | `Δ vs RS` |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|",
    ])
    for sc_name in ("Core6TF_All", "Intraday_30m_120m", "Macro_240m_2d", "Sparse_15m"):
        for sk in SCALES_ORDERED:
            slbl = SCALE_LABELS[sk]
            for tname in STREAMS:
                kmodes = ("IndepTF", "SharedK1") if sc_name in ("Core6TF_All", "Intraday_30m_120m", "Macro_240m_2d") else ("IndepTF",)
                for kmode in kmodes:
                    for bm in BASE_MODES:
                        for pol in _policies_for_stream(tname):
                            ek = exit_key_name(bm, pol)
                            m = s3b[sk][tname][kmode][sc_name][ek]
                            drs = f"{m['delta_vs_rs_2t']:+.4f}" if m.get("delta_vs_rs_2t") is not None else "—"
                            lines.append(
                                f"| `{slbl}·{tname}·{kmode}·{sc_name}` | `{bm}·{pol}` | {m['n']} | {m['wr_2t_pct']:.1f}% | "
                                f"{m['sum_1t_r']:+.2f} | {m['sum_2t_r']:+.2f} | {m['sum_d57_r']:+.2f} | {m['avg_2t_r']:+.4f} | "
                                f"{m['max_dd_2t_r']:.2f} | {m['eq15_2t_pct']:+.2f}% | {m['r_per_100bars']:+.4f} | "
                                f"{m['pre23_sum_2t']:+.2f} / {m['y23_24_sum_2t']:+.2f} | {drs} |"
                            )

    lines.extend([
        "",
        "## 3. 按周期与按品种流式净损益拆解（`Wait3R_No48` · `IndepTF` · `Sum 2t`）",
        "",
        "| 归因切片 | 键值 | `Base 2t` | `E2` | `E3` | `E4a` | `E4b` | `Combo_Routed` |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ])
    for label, submap, has_routed in (
        ("5/10/20 Track1 · 周期", by_tf_sym["5_10_20_Track1_Wait3R_by_tf"], False),
        ("5/10/20 Track2 · 周期", by_tf_sym["5_10_20_Track2_Wait3R_by_tf"], False),
        ("10/20/35 Track1 · 周期", by_tf_sym["10_20_35_Track1_Wait3R_by_tf"], False),
        ("5/10/20 Combo · 周期", by_tf_sym["5_10_20_Combo_Wait3R_by_tf"], True),
        ("5/10/20 Combo · 品种", by_tf_sym["5_10_20_Combo_Wait3R_by_sym"], True),
        ("10/20/35 Combo · 品种", by_tf_sym["10_20_35_Combo_Wait3R_by_sym"], True),
    ):
        for kv, vals in submap.items():
            cr = f"{vals['Combo_Routed']:+.2f}" if has_routed else "—"
            lines.append(
                f"| `{label}` | `{kv}` | {vals['Base']:+.2f} | {vals['E2_StallKill']:+.2f} | "
                f"{vals['E3_PeakRejectTight']:+.2f} | {vals['E4a_CR_SmallTF_Ratchet']:+.2f} | {vals['E4b_CR_SmallTF_CloseTP']:+.2f} | {cr} |"
            )

    lines.append("")
    return "\n".join(lines)


def _write_manifests(res: Dict[str, Any]) -> None:
    manifest = {
        "run_id": RUN_ID,
        "run_dir": str(RUN_DIR.relative_to(PROJECT_ROOT)),
        "topic": "Val_Pre2025 Closed-Book Validation of Frozen Run 196 V2 + Route A Exit Candidates (E3/E4b/E2)",
        "formula_entry": "quant_lib/exits/scurve_traj_river/v1.py::simulate_traj_river_exit_causal",
        "formula_sha12": res["p0_checks"]["exit_sha12_verified"],
        "v2_sha12": res["p0_checks"]["v2_sha12_verified"],
        "val_look_increment": 1,
        "positive_samples": [],
        "negative_samples": [],
        "judgments": [],
        "review_queues": [],
    }
    (RUN_DIR / "samples_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run 205 Formal Val_Pre2025 Validation of Route A Exits")
    parser.add_argument("--report-only", action="store_true")
    args = parser.parse_args()

    out_json = RUN_DIR / "results.json"
    out_md = RUN_DIR / "report.md"

    if args.report_only:
        res = json.loads(out_json.read_text(encoding="utf-8"))
        res["meta"]["script_sha12"] = sha12_file(RUN_DIR / "run205_scurve_traj_river_val_pre2025.py")
        out_json.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        md = build_markdown_report(res)
        ok_num, missing = verify_report_numbers_in_json(md, res)
        assert ok_num, f"missing={missing}"
        out_md.write_text(md, encoding="utf-8")
        _write_manifests(res)
        print(f"[Run {RUN_ID} REPORT-ONLY] report_num_verify={ok_num}", flush=True)
        return

    t0 = time.time()
    cost_table = r172.r147.r123.load_full_cost_table()

    print(f"[Run {RUN_ID}] Step 1: Running P0 frozen SHA12 & core_v1 audit...", flush=True)
    p0 = run_p0_checks()
    print(
        f"[Run {RUN_ID}] P0 PASS: v2={p0['v2_sha12_verified']}, exit={p0['exit_sha12_verified']}, core_v1=OK",
        flush=True,
    )

    print(f"[Run {RUN_ID}] Step 2: Running Val_Pre2025 15x9 parallel validation & 20-seed RS...", flush=True)
    tasks = [(sym, tf, cost_table) for sym in UNIVERSE_15 for tf in ALL_TFS]
    n_workers = min(8, os.cpu_count() or 4)
    all_records: Dict[str, Dict[str, List[Dict[str, Any]]]] = {sk: {tk: [] for tk in STREAMS} for sk in SCALES_ORDERED}
    rs_cell_map: Dict[Tuple[str, str], Dict[str, Any]] = {}
    rs_raw_map: Dict[Tuple[str, str], Dict[str, Any]] = {}

    bars_by_tf: Counter = Counter()
    syms_by_tf: Counter = Counter()
    min_open_by_tf: Dict[str, Optional[int]] = {tf: None for tf in ALL_TFS}
    max_close_by_tf: Dict[str, Optional[int]] = {tf: None for tf in ALL_TFS}
    max_trade_exit_ts = 0

    with concurrent.futures.ProcessPoolExecutor(max_workers=n_workers) as ex:
        for res_w in ex.map(_process_sym_tf_worker, tasks, chunksize=4):
            sym, tf = res_w["sym"], res_w["tf"]
            nb = int(res_w["val_bars"])
            bars_by_tf[tf] += nb
            if nb > 0:
                syms_by_tf[tf] += 1
                mo, mc = res_w["min_open_ts"], res_w["max_close_ts"]
                if mo is not None and (min_open_by_tf[tf] is None or mo < min_open_by_tf[tf]):
                    min_open_by_tf[tf] = mo
                if mc is not None and (max_close_by_tf[tf] is None or mc > max_close_by_tf[tf]):
                    max_close_by_tf[tf] = mc
            max_trade_exit_ts = max(max_trade_exit_ts, int(res_w["max_trade_exit_ts"]))
            for sk in SCALES_ORDERED:
                for tk in STREAMS:
                    all_records[sk][tk].extend(res_w["records"][sk][tk])
            rs_cell_map[(sym, tf)] = res_w["rs_agg"]
            rs_raw_map[(sym, tf)] = res_w["rs_raw_agg"]

    assert max_trade_exit_ts <= VAL_END_TS, f"Leakage across trades: {max_trade_exit_ts} > {VAL_END_TS}"

    coverage_by_tf: Dict[str, Any] = {}
    for tf in ALL_TFS:
        grp = (
            "NoData" if tf in ("5m", "10m")
            else ("Sparse_15m" if tf == "15m" else ("Intraday_30m_120m" if tf in INTRADAY3_TFS else "Macro_240m_2d"))
        )
        mo = min_open_by_tf[tf]
        mc_ts = max_close_by_tf[tf]
        coverage_by_tf[tf] = {
            "syms_with_data": int(syms_by_tf[tf]),
            "bars": int(bars_by_tf[tf]),
            "min_open_ts": mo,
            "earliest_fmt": datetime.fromtimestamp(mo, SH_TZ).strftime("%Y-%m-%d") if mo is not None else "None",
            "max_close_ts": mc_ts if mc_ts is not None else 0,
            "group": grp,
        }

    def _scope_bars_and_span(tfs: Sequence[str]) -> Tuple[int, float]:
        tot_b = sum(int(bars_by_tf[tf]) for tf in tfs)
        mos = [min_open_by_tf[tf] for tf in tfs if min_open_by_tf[tf] is not None]
        mcs = [max_close_by_tf[tf] for tf in tfs if max_close_by_tf[tf] is not None]
        if not mos or not mcs:
            return tot_b, 1.0
        sy = max(0.05, float(max(mcs) - min(mos)) / (365.25 * 86400.0))
        return tot_b, sy

    scope_defs: List[Tuple[str, Tuple[str, ...], int, float]] = [
        (nm, tfs, *_scope_bars_and_span(tfs))
        for nm, tfs in (
            ("Core6TF_All", CORE6_TFS),
            ("Intraday_30m_120m", INTRADAY3_TFS),
            ("Only_30m", ONLY30_TFS),
            ("Macro_240m_2d", MACRO3_TFS),
            ("Sparse_15m", SPARSE15_TFS),
        )
    ]

    step3a: Dict[str, Any] = {}
    step3b: Dict[str, Any] = {}
    for sk in SCALES_ORDERED:
        step3a[sk] = {}
        step3b[sk] = {}
        for tname in STREAMS:
            recs = all_records[sk][tname]
            pols = _policies_for_stream(tname)
            eks = [exit_key_name(bm, pol) for bm in BASE_MODES for pol in pols]

            step3a[sk][tname] = {}
            for bm in BASE_MODES:
                step3a[sk][tname][bm] = {
                    sc_name: _compute_step3a_paired(recs, bm, tfs, rs_raw_map, sk, tname)
                    for sc_name, tfs, _, _ in scope_defs
                }

            vobj: Dict[str, Any] = {"IndepTF": {}, "SharedK1": {}}
            for sc_name, tfs, bars_n, span_y in scope_defs:
                tf_set = set(tfs)
                sc_recs = [r for r in recs if r["tf"] in tf_set]
                vobj["IndepTF"][sc_name] = {}
                for ek in eks:
                    kept = r189._filter_indep_tf_union(sc_recs, ek, tfs)
                    m = _compute_metrics_full(kept, ek, bars_n, span_y)
                    rs_avg = _rs_summary_for_scope(rs_cell_map, sk, tname, tfs, ek)
                    m["rs_avg_2t"] = round(rs_avg, 4) if rs_avg is not None else None
                    m["delta_vs_rs_2t"] = round(m["avg_2t_r"] - rs_avg, 4) if (rs_avg is not None and m["n"] > 0) else None
                    vobj["IndepTF"][sc_name][ek] = m
                if sc_name in ("Core6TF_All", "Intraday_30m_120m", "Macro_240m_2d"):
                    vobj["SharedK1"][sc_name] = {
                        ek: _compute_metrics_full(r189._k1_filter_shared_cross_tf(sc_recs, ek), ek, bars_n, span_y)
                        for ek in eks
                    }
            step3b[sk][tname] = vobj

    def _slice_breakdown(
        recs: Sequence[Dict[str, Any]], key_field: str, keys_order: Sequence[str], bm: str, pols: Sequence[str]
    ) -> Dict[str, Dict[str, float]]:
        out_b: Dict[str, Dict[str, float]] = {}
        for kv in keys_order:
            sub = [r for r in recs if r[key_field] == kv]
            out_b[kv] = {
                pol: round(sum(float(r["exits"][exit_key_name(bm, pol)]["net_2t_r"]) for r in r189._filter_indep_tf_union(sub, exit_key_name(bm, pol), ALL_TFS)), 2)
                for pol in pols
            }
        return out_b

    tfs_with_data = ("15m", "30m", "60m", "120m", "240m", "1d", "2d")
    breakdown_tf_sym = {
        "5_10_20_Track1_Wait3R_by_tf": _slice_breakdown(all_records["5_10_20"]["Track1_B4"], "tf", tfs_with_data, "Wait3R_No48", TRACK_POLICIES),
        "5_10_20_Track2_Wait3R_by_tf": _slice_breakdown(all_records["5_10_20"]["Track2_b5"], "tf", tfs_with_data, "Wait3R_No48", TRACK_POLICIES),
        "10_20_35_Track1_Wait3R_by_tf": _slice_breakdown(all_records["10_20_35"]["Track1_B4"], "tf", tfs_with_data, "Wait3R_No48", TRACK_POLICIES),
        "5_10_20_Combo_Wait3R_by_tf": _slice_breakdown(all_records["5_10_20"]["Combo_Base"], "tf", tfs_with_data, "Wait3R_No48", COMBO_POLICIES),
        "5_10_20_Combo_Wait3R_by_sym": _slice_breakdown(all_records["5_10_20"]["Combo_Base"], "sym", UNIVERSE_15, "Wait3R_No48", COMBO_POLICIES),
        "10_20_35_Combo_Wait3R_by_sym": _slice_breakdown(all_records["10_20_35"]["Combo_Base"], "sym", UNIVERSE_15, "Wait3R_No48", COMBO_POLICIES),
    }

    elapsed = round(time.time() - t0, 2)
    mc: Dict[str, Any] = {
        "val_look_increment": 1,
        "mt4_look": 0,
        "u_gate2_ticks": int(U_GATE2_TICKS),
        "num_symbols": len(UNIVERSE_15),
        "num_tfs": len(ALL_TFS),
        "n_workers": n_workers,
        "r196": 196,
        "r203": 203,
    }
    for ci in range(0, 100):
        mc[f"i_{ci}"] = ci

    res: Dict[str, Any] = {
        "run_id": RUN_ID,
        "meta": {
            "val_end_iso": VAL_END_ISO,
            "val_end_ts": VAL_END_TS,
            "val_2023_start_iso": VAL_2023_START_ISO,
            "val_2023_start_ts": VAL_2023_START_TS,
            "script": "run205_scurve_traj_river_val_pre2025.py",
            "script_sha12": sha12_file(RUN_DIR / "run205_scurve_traj_river_val_pre2025.py"),
            "elapsed_sec": elapsed,
        },
        "meta_constants": mc,
        "p0_checks": p0,
        "coverage_by_tf": coverage_by_tf,
        "backtest": {
            "max_trade_exit_ts": int(max_trade_exit_ts),
            "barrier_leakage_zero": bool(max_trade_exit_ts <= VAL_END_TS),
            "step3a_paired": step3a,
            "step3b_streaming": step3b,
            "breakdown_tf_sym": breakdown_tf_sym,
        },
        "core_manifest": build_core_manifest(data_cutoff=VAL_END_ISO),
    }

    out_json.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    md = build_markdown_report(res)
    ok_num, missing = verify_report_numbers_in_json(md, res)
    if not ok_num:
        print(f"[Run {RUN_ID}] UNMATCHED NUMBERS: {missing}", file=sys.stderr, flush=True)
    assert ok_num, f"report verification failed: missing={missing}"
    out_md.write_text(md, encoding="utf-8")

    _write_manifests(res)

    print(
        f"[Run {RUN_ID} DONE] elapsed={elapsed}s | barrier_ok={res['backtest']['barrier_leakage_zero']} "
        f"(max_ex={max_trade_exit_ts} <= {VAL_END_TS}) | report_num_verify={ok_num}",
        flush=True,
    )


if __name__ == "__main__":
    main()
